/**
 * Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
 *
 * PROPRIETARY AND CONFIDENTIAL
 * This software is the exclusive property of MOTOR Information Systems and its
 * affiliates. It is protected by copyright law and international treaties.
 * Unauthorized reproduction, distribution, disclosure, reverse engineering, or
 * use of this software, in whole or in part, without the prior written consent
 * of MOTOR Information Systems is strictly prohibited.
 *
 * PRIVACY NOTICE
 * This software may process data about vehicles, dealers, and end users in
 * connection with its operation. All data handling must comply with the MOTOR
 * Information Systems Privacy Policy and applicable privacy laws including GDPR,
 * CCPA, and any other regulations in force in the jurisdiction of use. This
 * software must not be deployed to collect, store, or transmit personal data
 * without appropriate authorisation, data-processing agreements, and security
 * controls. Data subjects retain rights of access, correction, deletion, and
 * portability as required by applicable law.
 *
 * For licensing or privacy inquiries: legal@motorinformationsystems.com
 */
import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as elbv2 from 'aws-cdk-lib/aws-elasticloadbalancingv2';
import { Construct } from 'constructs';

export interface EcsServiceConstructProps {
  cluster: ecs.Cluster;
  serviceName: string;
  image: ecs.ContainerImage;
  cpu?: number;
  memoryLimitMiB?: number;
  containerPort: number;
  taskRole: iam.IRole;
  environment?: Record<string, string>;
  securityGroups?: ec2.ISecurityGroup[];
  vpcSubnets?: ec2.SubnetSelection;
  enablePublicAlb?: boolean;
  desiredCount?: number;
  healthCheckPath?: string;
}

export class EcsServiceConstruct extends Construct {
  public readonly service: ecs.FargateService;
  public readonly securityGroup: ec2.SecurityGroup;
  public readonly alb?: elbv2.ApplicationLoadBalancer;

  constructor(scope: Construct, id: string, props: EcsServiceConstructProps) {
    super(scope, id);

    const vpc = props.cluster.vpc;

    // Per-service security group
    this.securityGroup = new ec2.SecurityGroup(this, 'Sg', {
      vpc,
      description: `SG for ${props.serviceName}`,
      allowAllOutbound: true,
    });

    const logGroup = new logs.LogGroup(this, 'LogGroup', {
      logGroupName: `/scraper/${props.serviceName}`,
      retention: logs.RetentionDays.ONE_WEEK,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const taskDef = new ecs.FargateTaskDefinition(this, 'TaskDef', {
      cpu: props.cpu ?? 512,
      memoryLimitMiB: props.memoryLimitMiB ?? 1024,
      taskRole: props.taskRole,
    });

    taskDef.addContainer('Container', {
      image: props.image,
      containerName: props.serviceName,
      portMappings: [{ containerPort: props.containerPort }],
      environment: props.environment ?? {},
      logging: ecs.LogDrivers.awsLogs({
        logGroup,
        streamPrefix: props.serviceName,
      }),
      healthCheck: {
        command: ['CMD-SHELL', `curl -f http://localhost:${props.containerPort}/health || exit 1`],
        interval: cdk.Duration.seconds(30),
        timeout: cdk.Duration.seconds(10),
        retries: 3,
        startPeriod: cdk.Duration.seconds(60),
      },
    });

    this.service = new ecs.FargateService(this, 'Service', {
      cluster: props.cluster,
      taskDefinition: taskDef,
      desiredCount: props.desiredCount ?? 1,
      securityGroups: [this.securityGroup, ...(props.securityGroups ?? [])],
      vpcSubnets: props.vpcSubnets ?? { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      circuitBreaker: { rollback: true },
      enableExecuteCommand: true,
    });

    // Optional public ALB
    if (props.enablePublicAlb) {
      this.alb = new elbv2.ApplicationLoadBalancer(this, 'Alb', {
        vpc,
        internetFacing: true,
      });

      const listener = this.alb.addListener('Listener', {
        port: 80,
        open: true,
      });

      listener.addTargets('Target', {
        port: props.containerPort,
        protocol: elbv2.ApplicationProtocol.HTTP,
        targets: [this.service],
        healthCheck: {
          path: props.healthCheckPath ?? '/health',
          interval: cdk.Duration.seconds(30),
        },
      });

      new cdk.CfnOutput(this, 'AlbDns', {
        value: this.alb.loadBalancerDnsName,
        description: `${props.serviceName} ALB DNS`,
      });
    }
  }
}
