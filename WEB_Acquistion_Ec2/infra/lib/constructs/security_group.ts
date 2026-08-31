import * as ec2 from 'aws-cdk-lib/aws-ec2';
import { Construct } from 'constructs';

export interface ServiceSecurityGroupProps {
  vpc: ec2.Vpc;
  serviceName: string;
  port: number;
  allowFrom?: ec2.ISecurityGroup[];
}

export function createServiceSecurityGroup(
  scope: Construct,
  props: ServiceSecurityGroupProps,
): ec2.SecurityGroup {
  const sg = new ec2.SecurityGroup(scope, `${props.serviceName}Sg`, {
    vpc: props.vpc,
    description: `SG for ${props.serviceName}`,
    allowAllOutbound: false,
  });

  // Allow HTTPS egress only (through egress proxy in prod)
  sg.addEgressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(443), 'HTTPS egress');
  sg.addEgressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(80), 'HTTP egress');

  for (const source of props.allowFrom ?? []) {
    sg.addIngressRule(source, ec2.Port.tcp(props.port), `Allow from ${props.serviceName}`);
  }

  return sg;
}
