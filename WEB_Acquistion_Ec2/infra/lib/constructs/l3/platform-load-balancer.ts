import * as cdk from 'aws-cdk-lib';
import * as acm from 'aws-cdk-lib/aws-certificatemanager';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as elbv2 from 'aws-cdk-lib/aws-elasticloadbalancingv2';
import * as wafv2 from 'aws-cdk-lib/aws-wafv2';
import { Construct } from 'constructs';
import { INTERNAL_CLIENT_CIDRS } from '../../config/constants';

export interface PlatformLoadBalancerProps {
  certificateArn: string;
  loadBalancerName: string;
  vpc: ec2.IVpc;
  vpcSubnets?: ec2.SubnetSelection;
}

export interface AddServiceProps {
  conditions?: elbv2.ListenerCondition[];
  containerPort: number;
  healthCheckPath?: string;
  priority?: number;
  service: ecs.FargateService;
}

export class PlatformLoadBalancer extends Construct {
  public readonly alb: elbv2.ApplicationLoadBalancer;
  public readonly httpsListener: elbv2.ApplicationListener;

  constructor(scope: Construct, id: string, props: PlatformLoadBalancerProps) {
    super(scope, id);

    if (props.loadBalancerName.length > 32) {
      throw new Error(`Load balancer name "${props.loadBalancerName}" exceeds the 32-character AWS limit`);
    }

    this.alb = new elbv2.ApplicationLoadBalancer(this, 'Alb', {
      vpc: props.vpc,
      loadBalancerName: props.loadBalancerName,
      idleTimeout: cdk.Duration.minutes(10),
      internetFacing: false,
      vpcSubnets: props.vpcSubnets,
    });

    const allowClients = (port: ec2.Port, protocolName: string) => {
      this.alb.connections.allowFrom(ec2.Peer.ipv4(props.vpc.vpcCidrBlock), port, `Allow VPC ${protocolName} clients`);
      for (const source of INTERNAL_CLIENT_CIDRS) {
        this.alb.connections.allowFrom(ec2.Peer.ipv4(source.cidr), port, `Allow ${source.name} ${protocolName} clients`);
      }
    };

    const certificate = acm.Certificate.fromCertificateArn(this, 'AlbCertificate', props.certificateArn);
    allowClients(ec2.Port.tcp(80), 'HTTP');
    allowClients(ec2.Port.tcp(443), 'HTTPS');

    const httpListener = this.alb.addListener('HttpListener', {
      port: 80,
      open: false,
    });
    httpListener.addAction('RedirectToHttps', {
      action: elbv2.ListenerAction.redirect({
        protocol: 'HTTPS',
        port: '443',
        permanent: true,
      }),
    });

    this.httpsListener = this.alb.addListener('HttpsListener', {
      port: 443,
      certificates: [certificate],
      open: false,
    });

    const webAcl = new wafv2.CfnWebACL(this, 'WebAcl', {
      defaultAction: { allow: {} },
      scope: 'REGIONAL',
      visibilityConfig: {
        cloudWatchMetricsEnabled: true,
        metricName: `${props.loadBalancerName}-web-acl`,
        sampledRequestsEnabled: true,
      },
      rules: [
        {
          name: 'AWSManagedCommonRules',
          priority: 0,
          overrideAction: { none: {} },
          statement: {
            managedRuleGroupStatement: {
              vendorName: 'AWS',
              name: 'AWSManagedRulesCommonRuleSet',
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: `${props.loadBalancerName}-common-rules`,
            sampledRequestsEnabled: true,
          },
        },
        {
          name: 'AWSManagedKnownBadInputs',
          priority: 1,
          overrideAction: { none: {} },
          statement: {
            managedRuleGroupStatement: {
              vendorName: 'AWS',
              name: 'AWSManagedRulesKnownBadInputsRuleSet',
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: `${props.loadBalancerName}-known-bad-inputs`,
            sampledRequestsEnabled: true,
          },
        },
        {
          name: 'AWSManagedIpReputation',
          priority: 2,
          overrideAction: { none: {} },
          statement: {
            managedRuleGroupStatement: {
              vendorName: 'AWS',
              name: 'AWSManagedRulesAmazonIpReputationList',
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: `${props.loadBalancerName}-ip-reputation`,
            sampledRequestsEnabled: true,
          },
        },
      ],
    });

    new wafv2.CfnWebACLAssociation(this, 'WebAclAssociation', {
      resourceArn: this.alb.loadBalancerArn,
      webAclArn: webAcl.attrArn,
    });

    new cdk.CfnOutput(this, 'AlbDns', {
      value: this.alb.loadBalancerDnsName,
      description: 'Platform ALB DNS',
    });
  }

  public addService(id: string, props: AddServiceProps): elbv2.ApplicationTargetGroup {
    const hasRuleConfiguration = props.priority !== undefined || props.conditions !== undefined;
    if (hasRuleConfiguration && (props.priority === undefined || props.conditions === undefined || props.conditions.length === 0)) {
      throw new Error('Load-balanced services with listener rules require both priority and conditions');
    }

    return this.httpsListener.addTargets(id, {
      port: props.containerPort,
      protocol: elbv2.ApplicationProtocol.HTTP,
      targets: [props.service],
      priority: props.priority,
      conditions: props.conditions,
      healthCheck: {
        path: props.healthCheckPath ?? '/health',
        interval: cdk.Duration.seconds(30),
      },
    });
  }
}
