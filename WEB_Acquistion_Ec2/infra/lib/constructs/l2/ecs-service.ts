import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';

export interface ServiceConnectOptions {
  advertise?: boolean;
  discoveryName?: string;
  dnsName?: string;
  namespace?: string;
  portMappingName?: string;
  perRequestTimeout?: cdk.Duration;
  idleTimeout?: cdk.Duration;
}

export interface EcsServiceConstructProps {
  cluster: ecs.Cluster;
  serviceName: string;
  image: ecs.ContainerImage;
  cpu?: number;
  memoryLimitMiB?: number;
  containerPort: number;
  appProtocol?: ecs.AppProtocol;
  environment?: Record<string, string>;
  secrets?: Record<string, ecs.Secret>;
  securityGroups?: ec2.ISecurityGroup[];
  vpcSubnets?: ec2.SubnetSelection;
  desiredCount?: number;
  containerHealthCheckCommand?: string[];
  healthCheckPath?: string;
  linuxParameters?: ecs.LinuxParameters;
  enableExecuteCommand?: boolean;
  serviceConnect?: ServiceConnectOptions;
}

export class EcsServiceConstruct extends Construct implements iam.IGrantable {
  public readonly grantPrincipal: iam.IPrincipal;
  public readonly service: ecs.FargateService;
  public readonly securityGroup: ec2.SecurityGroup;
  public readonly taskDefinition: ecs.FargateTaskDefinition;
  public readonly taskRole: iam.IRole;

  constructor(scope: Construct, id: string, props: EcsServiceConstructProps) {
    super(scope, id);

    const vpc = props.cluster.vpc;
    const stackNameLower = cdk.Stack.of(this).stackName.toLowerCase();

    this.securityGroup = new ec2.SecurityGroup(this, 'SecurityGroup', {
      vpc,
      description: `Security group for ${props.serviceName}`,
      allowAllOutbound: true,
    });

    const logGroup = new logs.LogGroup(this, 'LogGroup', {
      logGroupName: `/${stackNameLower}/${props.serviceName}`,
      retention: logs.RetentionDays.TWO_MONTHS,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    this.taskDefinition = new ecs.FargateTaskDefinition(this, 'TaskDef', {
      family: `${stackNameLower}-${props.serviceName}`,
      cpu: props.cpu ?? 512,
      memoryLimitMiB: props.memoryLimitMiB ?? 1024,
    });
    this.taskRole = this.taskDefinition.taskRole;
    this.grantPrincipal = this.taskRole;

    const portMappingName = props.serviceConnect?.portMappingName ?? `${props.serviceName}-http`;
    const serviceConnectServices =
      props.serviceConnect?.advertise === true
        ? [
            {
              portMappingName,
              discoveryName: props.serviceConnect.discoveryName ?? props.serviceName,
              dnsName: props.serviceConnect.dnsName ?? props.serviceName,
              port: props.containerPort,
              ...(props.serviceConnect.perRequestTimeout ? { perRequestTimeout: props.serviceConnect.perRequestTimeout } : {}),
              ...(props.serviceConnect.idleTimeout ? { idleTimeout: props.serviceConnect.idleTimeout } : {}),
            },
          ]
        : undefined;
    const containerHealthCheckPath = props.healthCheckPath ?? '/health';
    const containerHealthCheckCommand = props.containerHealthCheckCommand ?? [
      'CMD-SHELL',
      `curl -fsS --max-time 5 http://127.0.0.1:${props.containerPort}${containerHealthCheckPath} >/dev/null`,
    ];

    this.taskDefinition.addContainer('Container', {
      image: props.image,
      containerName: props.serviceName,
      portMappings: [
        {
          containerPort: props.containerPort,
          name: portMappingName,
          ...(props.appProtocol ? { appProtocol: props.appProtocol } : {}),
        },
      ],
      environment: props.environment ?? {},
      secrets: props.secrets ?? {},
      logging: ecs.LogDrivers.awsLogs({
        logGroup,
        streamPrefix: props.serviceName,
      }),
      healthCheck: {
        command: containerHealthCheckCommand,
        interval: cdk.Duration.seconds(30),
        timeout: cdk.Duration.seconds(10),
        retries: 3,
        startPeriod: cdk.Duration.seconds(60),
      },
      linuxParameters: props.linuxParameters,
    });

    this.service = new ecs.FargateService(this, 'Service', {
      cluster: props.cluster,
      taskDefinition: this.taskDefinition,
      serviceName: props.serviceName,
      desiredCount: props.desiredCount ?? 1,
      minHealthyPercent: 50,
      securityGroups: [this.securityGroup, ...(props.securityGroups ?? [])],
      vpcSubnets: props.vpcSubnets ?? { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      circuitBreaker: { rollback: true },
      enableExecuteCommand: props.enableExecuteCommand ?? false,
      serviceConnectConfiguration: props.serviceConnect
        ? {
            ...(props.serviceConnect.namespace ? { namespace: props.serviceConnect.namespace } : {}),
            services: serviceConnectServices,
            logDriver: ecs.LogDrivers.awsLogs({
              logGroup,
              streamPrefix: `${props.serviceName}-service-connect`,
            }),
          }
        : undefined,
    });
  }
}
